"""Renting at the counter and on the phone: cash, UPI, part payments, and people we know."""

from datetime import time, timedelta

import pytest
from django.core import mail
from django.utils import timezone

from core.models import CheckOut, Reservation
from events.models import Event
from money.models import Invoice, Payment, PracticeOrder, Refund
from money.providers import practice
from rentals.models import Customer, Rental, shop_of
from rentals.tasks import release_unpaid, remind_customers

from .factories import api, home, in_days, make_manager, make_member, make_owner
from .test_rentals import (
    bring_back,
    day,
    hand_over,
    link,
    make_product,
    manage,
    money,
    paid_rental,
    pay,
    rent,
    rental_of,
    tags_of,
)

pytestmark = pytest.mark.django_db

WALKS_IN = {"full_name": "Ravi Patidar", "phone": "98930 44556"}


@pytest.fixture(autouse=True)
def shop(settings):
    settings.PRACTICE_PAYMENTS = True
    shop = shop_of(home())
    shop.is_open = True
    shop.gstin = "23ABCDE1234F1Z5"
    # Nearly always open, so that it doesn't matter at what time these tests run.
    shop.opens_at, shop.closes_at = time(0), time(23, 59)
    shop.save()
    return shop


def at_counter(product, first=0, last=1, quantity=1, customer=WALKS_IN, key=None, **more):
    data = {
        "lines": [{"product": product.slug, "quantity": quantity}],
        "first_day": day(first),
        "last_day": day(last),
        **({"customer": customer} if isinstance(customer, dict) else {"customer_id": customer}),
        **more,
    }
    headers = {"Idempotency-Key": key} if key else {}
    return api(make_manager()).post("/api/v1/rentals/", data, headers=headers)


def made(product, **options):
    answer = at_counter(product, **options)
    assert answer.status_code == 201, answer.json()
    return Rental.objects.get(reference=answer.json()["reference"])


def cash(amount, provider="cash", **more):
    return {"amount": amount, "provider": provider, **more}


class TestSomeoneAtTheCounter:
    def test_pays_in_cash_and_gets_the_deposit_back_in_cash(self):
        camera = make_product()
        rental = made(camera, payment=cash(7360_00))
        assert (rental.status, rental.total, rental.owed) == ("CONFIRMED", 7360_00, 0)
        assert rental.customer.email == ""
        assert money() == {"cash": 7360_00, "advances": -7360_00}

        assert hand_over(rental).json()["status"] == "OUT"
        bring_back(rental)
        closed = manage(rental, "close", {"pay_back_by": "cash"}).json()
        assert closed["status"] == "CLOSED"
        assert [refund["status"] for refund in closed["payments"][0]["refunds"]] == ["DONE"]
        assert money() == {
            "cash": 2360_00,
            "rent": -2000_00,
            "cgst": -180_00,
            "sgst": -180_00,
        }

    def test_every_step_says_who_did_it(self):
        rental = made(make_product(), payment=cash(7360_00, "upi", note="4025 1170 3311"))
        manager = rental.made_by
        found = api(make_manager()).get(f"/api/v1/rentals/{rental.reference}/").json()
        assert found["made_by"] == manager.full_name
        assert found["payments"][0]["taken_by"] == manager.full_name
        assert found["payments"][0]["note"] == "4025 1170 3311"
        assert money()["bank"] == 7360_00
        taken = Event.objects.get(type="payment.taken")
        assert (taken.actor, taken.data["amount"]) == (manager, 7360_00)

    def test_someone_who_came_before_is_found_by_their_phone_number(self):
        camera = make_product()
        made(camera)
        again = made(camera, customer=WALKS_IN | {"phone": "+91-98930-44556", "address": "Indore"})
        assert Customer.objects.count() == 1
        assert again.customer.address == "Indore"

        known = made(camera, first=5, last=6, customer=again.customer_id)
        assert known.customer == again.customer

    def test_a_phone_that_sends_it_twice_makes_one_rental(self):
        camera = make_product()
        manager = api(make_manager())
        data = {
            "lines": [{"product": camera.slug, "quantity": 1}],
            "first_day": day(0),
            "last_day": day(0),
            "customer": WALKS_IN,
            "payment": cash(100_00),
        }
        headers = {"Idempotency-Key": "from-the-phone"}
        first = manager.post("/api/v1/rentals/", data, headers=headers)
        second = manager.post("/api/v1/rentals/", data, headers=headers)
        assert first.json()["reference"] == second.json()["reference"]
        assert Payment.objects.count() == 1

    def test_a_wrong_payment_means_no_rental_at_all(self):
        answer = at_counter(make_product(), payment=cash(9999_00))
        assert answer.json()["detail"] == "Only ₹7,360 is open."
        assert not Rental.objects.exists()

    def test_members_can_not_do_it(self):
        product = make_product()
        member = api(make_member())
        assert member.post("/api/v1/rentals/", {}).status_code == 403
        assert member.get("/api/v1/customers/").status_code == 403
        rental = made(product)
        path = f"/api/v1/rentals/{rental.reference}/payments/"
        assert member.post(path, cash(1)).status_code == 403

    @pytest.mark.parametrize("customer", [{}, {"customer": None, "customer_id": None}], ids=str)
    def test_someone_has_to_rent_it(self, customer):
        data = {"lines": [{"product": make_product().slug, "quantity": 1}]}
        data |= {"first_day": day(0), "last_day": day(0)} | customer
        assert "customer" in api(make_manager()).post("/api/v1/rentals/", data).json()["errors"]

    def test_the_same_items_are_never_promised_twice(self):
        camera = make_product(items=1)
        made(camera, first=1, last=3)
        assert at_counter(camera, first=3, last=4).json()["code"] == "not_enough_left"
        assert rent(camera, first=2, last=2).json()["code"] == "not_enough_left"

    def test_an_email_goes_out_if_there_is_an_address(
        self, shop, django_capture_on_commit_callbacks
    ):
        camera = make_product()
        with django_capture_on_commit_callbacks(execute=True):
            made(camera)
        assert mail.outbox == []
        with_email = {"full_name": "Meher Shah", "phone": "9000011111", "email": "M@example.com"}
        with django_capture_on_commit_callbacks(execute=True):
            made(camera, customer=with_email, payment=cash(1000_00))
        [message] = mail.outbox
        assert message.to == ["m@example.com"]
        assert "₹6,360 is still open." in message.body


class TestWhatTheyAgreeOn:
    def quote(self, product, **more):
        data = {"lines": [{"product": product.slug, "quantity": 1}]}
        data |= {"first_day": day(0), "last_day": day(1)} | more
        return api(make_manager()).post("/api/v1/rentals/quote/", data)

    def test_a_discount_lowers_the_tax_too(self):
        camera = make_product()
        price = self.quote(camera, discount=500_00).json()
        assert (price["discount"], price["rent"]) == (500_00, 1500_00)
        assert (price["cgst"], price["total"]) == (135_00, 1500_00 + 270_00 + 5000_00)

        rental = made(camera, discount=500_00, payment=cash(6770_00))
        hand_over(rental)
        content = Invoice.objects.get().content
        assert [line["amount"] for line in content["lines"]] == [2000_00, -500_00]
        assert (content["amount"], content["total"]) == (1500_00, 1770_00)
        assert money()["rent"] == -1500_00

    def test_a_good_customer_pays_no_deposit(self):
        rental = made(make_product(), deposit=0, payment=cash(2360_00))
        assert (rental.deposit, rental.owed) == (0, 0)
        hand_over(rental)
        bring_back(rental)
        assert manage(rental, "close").json()["status"] == "CLOSED"
        assert not Refund.objects.exists()

    def test_nobody_gets_money_for_renting(self):
        answer = self.quote(make_product(), discount=2000_01)
        assert answer.json()["detail"] == "The discount is more than the rent."

    def test_staff_also_rent_out_what_is_not_in_the_shop(self):
        hidden = make_product("Old camera", is_published=False)
        make_product("Nothing left", items=0)
        manager = api(make_manager())
        days = {"first_day": day(0), "last_day": day(1)}
        [offer] = manager.get("/api/v1/rentals/offers/", days).json()
        assert (offer["slug"], offer["free"], offer["rent"]) == (hidden.slug, 2, 2000_00)
        made(hidden)
        [offer] = manager.get("/api/v1/rentals/offers/", days).json()
        assert offer["free"] == 1

    def test_scanning_a_label_finds_the_product(self):
        make_product("Canon R5")
        camera = make_product()
        tag = camera.items.first().asset_tag
        manager = api(make_manager())
        [offer] = manager.get("/api/v1/rentals/offers/", {"q": tag.lower()}).json()
        assert (offer["slug"], offer["scanned"]) == (camera.slug, tag)
        [offer] = manager.get("/api/v1/rentals/offers/", {"q": "fx3"}).json()
        assert offer["scanned"] is None

    def test_someone_can_still_rent_when_the_shop_closes(self, shop):
        """Online, it's too late for today. But at the counter, someone is still there."""
        shop.closes_at = time(0, 1)
        shop.save()
        camera = make_product()
        assert rent(camera, first=0, last=1).json()["code"] == "invalid_days"
        assert at_counter(camera, first=0, last=1).status_code == 201
        assert at_counter(camera, first=-1, last=1).json()["code"] == "invalid_days"
        # It can't be back today, because nobody is there tonight.
        today = at_counter(camera, first=0, last=0).json()
        assert today["detail"] == "The last day is over already. Pick a later one."


class TestPayingInParts:
    def take(self, rental, amount, provider="cash"):
        return manage(rental, "payments", cash(amount, provider))

    def test_some_now_and_the_rest_at_pickup(self):
        rental = made(make_product(), payment=cash(1000_00, "upi"))
        assert rental.owed == 6360_00
        refused = hand_over(rental).json()
        assert (refused["code"], refused["detail"]) == ("not_paid_yet", "₹6,360 is still open.")

        assert self.take(rental, 6360_01).json()["code"] == "too_much"
        assert self.take(rental, 6360_00).json()["owed"] == 0
        assert self.take(rental, 1).json()["code"] == "nothing_to_pay"
        assert money() == {"bank": 1000_00, "cash": 6360_00, "advances": -7360_00}
        assert hand_over(rental).status_code == 200

    def test_some_never_and_the_deposit_covers_it(self):
        rental = made(make_product(), payment=cash(5000_00))
        answer = manage(rental, "hand-over", {"asset_tags": tags_of(rental), "pays_later": True})
        assert (answer.json()["status"], answer.json()["owed"]) == ("OUT", 2360_00)
        assert money()["receivable"] == 2360_00
        bring_back(rental)

        closed = manage(rental, "close", {"pay_back_by": "cash"}).json()
        assert (closed["owed"], closed["paid"]) == (0, 2360_00)
        assert money() == {"cash": 2360_00, "rent": -2000_00, "cgst": -180_00, "sgst": -180_00}

    def test_a_regular_pays_when_they_bring_it_back(self):
        rental = made(make_product(), deposit=0)
        manage(rental, "hand-over", {"asset_tags": tags_of(rental), "pays_later": True})
        assert self.take(rental, 1000_00).json()["owed"] == 1360_00
        bring_back(rental)
        assert self.take(rental, 1360_00).json()["owed"] == 0
        assert manage(rental, "close", {"damage_fee": 300_00}).json()["owed"] == 300_00
        assert self.take(rental, 300_00, "card").json()["owed"] == 0
        assert money() == {
            "cash": 2360_00,
            "bank": 300_00,
            "rent": -2000_00,
            "cgst": -180_00,
            "sgst": -180_00,
            "damages": -300_00,
        }

    def test_a_mistake_is_undone_and_stays_visible(self):
        rental = made(make_product(), payment=cash(7360_00))
        payment = rental.payments.get()
        answer = manage(rental, f"payments/{payment.pk}/undo").json()
        assert answer["owed"] == 7360_00
        assert money() == {}
        assert answer["payments"][0]["refunds"][0]["reason"] == "MISTAKE"
        again = manage(rental, f"payments/{payment.pk}/undo")
        assert again.json()["code"] == "cannot_undo"
        assert Event.objects.filter(type="payment.undone").count() == 1

    def test_money_from_the_bank_can_not_be_undone_by_hand(self):
        rental = paid_rental(make_product())
        answer = manage(rental, f"payments/{rental.payments.get().pk}/undo")
        assert answer.json()["code"] == "cannot_undo"

    def test_the_customer_can_pay_the_rest_with_their_link(self):
        rental = made(make_product(), payment=cash(1000_00))
        page = api(None).get(link(rental.link_token)).json()
        assert (page["status"], page["to_pay"]) == ("CONFIRMED", 6360_00)
        assert pay(rental.link_token).json()["to_pay"] == 0
        assert money() == {"cash": 1000_00, "provider": 6360_00, "advances": -7360_00}

    def test_paying_online_and_at_the_counter_gives_one_back(
        self, django_capture_on_commit_callbacks
    ):
        rental = made(make_product(), customer=WALKS_IN | {"email": "ravi@example.com"})
        api(None).post(link(rental.link_token, "pay/"))
        self.take(rental, 7360_00)
        order = PracticeOrder.objects.get()
        proof = practice.pay(order) | {"order_number": order.order_number}
        with django_capture_on_commit_callbacks(execute=True):
            api(None).post(link(rental.link_token, "paid/"), proof)
        assert rental.owed == 0
        refund = Refund.objects.get()
        assert (refund.payment.provider, refund.amount) == ("practice", 7360_00)
        assert "We're sending it back." in mail.outbox[-1].body

    def test_someone_who_began_online_can_pay_at_the_counter(self):
        token = rent(make_product()).json()["token"]
        assert rental_of(token).status == "HELD"
        assert self.take(rental_of(token), 1000_00).json()["status"] == "CONFIRMED"
        Rental.objects.update(held_until=timezone.now() - timedelta(minutes=1))
        release_unpaid()
        assert rental_of(token).status == "CONFIRMED"

    def test_it_is_over_for_who_never_paid(self):
        token = rent(make_product()).json()["token"]
        Rental.objects.update(held_until=timezone.now() - timedelta(minutes=1))
        release_unpaid()
        assert self.take(rental_of(token), 1000_00).json()["code"] == "nothing_to_pay"


class TestPayingBack:
    def test_cash_waits_for_a_person(self):
        """The customer cancels online, and no program can open the cash box."""
        rental = made(make_product(), first=5, last=6, payment=cash(7360_00))
        cancelled = api(None).post(link(rental.link_token, "cancel/")).json()
        assert cancelled["refunds"][0]["status"] == "BY_HAND"
        assert money() == {"cash": 7360_00, "refunds": -7360_00}

        refund = Refund.objects.get()
        done = manage(rental, f"refunds/{refund.pk}/done", {"provider": "upi"}).json()
        assert done["payments"][0]["refunds"][0]["provider"] == "upi"
        assert money() == {"cash": 7360_00, "bank": -7360_00}
        again = manage(rental, f"refunds/{refund.pk}/done", {"provider": "cash"})
        assert again.json()["code"] == "paid_back_already"

    def test_online_money_goes_back_by_itself_and_the_rest_by_hand(self):
        rental = made(make_product(), first=5, last=6, payment=cash(5000_00))
        pay(rental.link_token)
        manage(rental, "cancel")
        found = {one.payment.provider: (one.status, one.amount) for one in Refund.objects.all()}
        assert found == {"cash": ("BY_HAND", 5000_00), "practice": ("PENDING", 2360_00)}

    def test_all_of_it_can_go_back_in_cash(self):
        rental = paid_rental(make_product())
        manage(rental, "cancel", {"pay_back_by": "cash"})
        assert Refund.objects.get().status == "DONE"
        assert money() == {"provider": 7360_00, "cash": -7360_00}

    def test_who_cancels_late_never_pays_more_than_they_paid(self):
        rental = made(make_product(), first=0, last=1, payment=cash(118_00))
        api(None).post(link(rental.link_token, "cancel/"))
        assert money() == {"cash": 118_00, "fees": -100_00, "cgst": -9_00, "sgst": -9_00}
        assert Invoice.objects.get().content["total"] == 118_00

    def test_who_never_paid_and_never_came_owes_nothing(self):
        rental = made(make_product(), first=0, last=0)
        Rental.objects.update(ends_at=in_days(-0.01), starts_at=in_days(-0.5))
        release_unpaid()
        rental.refresh_from_db()
        assert (rental.status, rental.owed) == ("CANCELLED", 0)
        assert money() == {}


class TestKeepingItLonger:
    def extend(self, rental, last):
        return manage(rental, "extend", {"last_day": day(last)})

    def test_it_costs_what_a_longer_rental_costs(self):
        camera = make_product(weekly_price=5000_00)
        rental = made(camera, first=0, last=3, deposit=0, payment=cash(4720_00))
        path = f"/api/v1/rentals/{rental.reference}/extension/"
        asked = api(make_manager()).get(path, {"last_day": day(6)}).json()
        # Four days cost 4,000, and a whole week costs 5,000.
        assert (asked["rent"], asked["total"]) == (1000_00, 1180_00)
        assert self.extend(rental, 6).json()["owed"] == 1180_00
        # Nothing was earned yet, so nothing is in the books.
        assert money() == {"cash": 4720_00, "advances": -4720_00}
        assert {one.ends_at for one in rental.reservations.active()} == {
            Rental.objects.get().ends_at
        }

    def test_with_the_items_at_home(self):
        rental = made(make_product(), payment=cash(7360_00))
        hand_over(rental)
        Rental.objects.update(reminded_at=timezone.now())
        answer = self.extend(rental, 3).json()
        assert (answer["status"], answer["days"], answer["owed"]) == ("OUT", 4, 2360_00)
        assert money()["receivable"] == 2360_00
        newest = Invoice.objects.first().content
        assert (newest["lines"][0]["days"], newest["total"]) == (2, 2360_00)
        rental.refresh_from_db()
        assert CheckOut.objects.get().due_at == rental.ends_at
        assert rental.reminded_at is None

        bring_back(rental)
        closed = manage(rental, "close", {"pay_back_by": "cash"}).json()
        assert (closed["late_fee"], closed["owed"]) == (0, 0)
        assert money() == {"cash": 4720_00, "rent": -4000_00, "cgst": -360_00, "sgst": -360_00}

    def test_other_bookings_move_out_of_the_way(self):
        camera = make_product(items=2)
        rental = made(camera, payment=cash(7360_00))
        [tag] = tags_of(rental)
        hand_over(rental, [tag])
        other = made(camera, first=2, last=4)
        # Put the next customer on the same item, as it can happen after a swap.
        Reservation.objects.filter(rental=other).update(asset=camera.items.get(asset_tag=tag))
        assert self.extend(rental, 3).status_code == 200
        assert tags_of(other) != [tag]

    def test_not_if_someone_else_needs_it(self):
        camera = make_product(items=1)
        rental = made(camera, payment=cash(7360_00))
        hand_over(rental)
        made(camera, first=3, last=4)
        refused = self.extend(rental, 3).json()
        assert refused["code"] == "kept_for_someone_else"
        assert "It has to come back on time." in refused["detail"]
        rental.refresh_from_db()
        assert rental.owed == 0
        assert self.extend(rental, 2).status_code == 200

    def test_only_forwards(self):
        rental = made(make_product(), first=0, last=3)
        assert self.extend(rental, 2).json()["code"] == "invalid_days"
        assert self.extend(rental, 40).json()["code"] == "invalid_days"
        manage(rental, "cancel")
        assert self.extend(rental, 5).json()["code"] == "wrong_status"


class TestCustomers:
    def find(self, **query):
        return api(make_manager()).get("/api/v1/customers/", query).json()["results"]

    def test_their_history(self):
        camera = make_product()
        rental = made(camera, payment=cash(7360_00))
        hand_over(rental)
        bring_back(rental, days_late=2)
        made(camera, first=5, last=6)
        [ravi] = self.find()
        assert (ravi["rental_count"], ravi["late_count"]) == (1, 1)

    @pytest.mark.parametrize("words", ["ravi pat", "98930 445", "+91 98930-44556", "RAVI@"])
    def test_are_found_by_anything_we_know(self, words):
        made(make_product(), customer=WALKS_IN | {"email": "ravi@example.com"})
        made(make_product("Canon R5"), customer={"full_name": "Zoya Khan", "phone": "70000 11111"})
        assert [one["full_name"] for one in self.find(search=words)] == ["Ravi Patidar"]

    def test_a_note_and_a_new_address(self):
        rental = made(make_product())
        path = f"/api/v1/customers/{rental.customer_id}/"
        changed = api(make_manager()).patch(path, {"note": "Shoots weddings", "state": "MH"})
        assert (changed.json()["note"], changed.json()["state"]) == ("Shoots weddings", "MH")
        assert "note" not in api(None).get(link(rental.link_token)).json()

    def test_two_customers_can_not_become_one(self):
        camera = make_product()
        first = made(camera)
        other = made(camera, customer={"full_name": "Zoya Khan", "phone": "70000 11111"})
        path = f"/api/v1/customers/{other.customer_id}/"
        answer = api(make_manager()).patch(path, {"phone": first.customer.phone})
        assert answer.json()["code"] == "customer_known"

    def test_who_is_blocked_can_not_rent_anywhere(self):
        camera = make_product()
        rental = made(camera, customer=WALKS_IN | {"email": "ravi@example.com"})
        path = f"/api/v1/customers/{rental.customer_id}/"
        api(make_owner()).patch(path, {"is_blocked": True})
        again = at_counter(camera, first=5, last=6)
        assert again.json()["detail"] == "You don't rent to Ravi Patidar any more."
        # Online, another email address doesn't help, and nobody hears why.
        online = rent(camera, first=5, last=6, email="new@example.com", phone="+91 9893044556")
        assert online.status_code == 403
        assert "blocked" not in online.json()["detail"]

    def test_a_stranger_can_not_change_a_customer(self):
        """Anyone can type anyone's email into the shop."""
        camera = make_product()
        mine = rental_of(rent(camera).json()["token"]).customer
        other = rent(camera, phone="+91 70000 99999", full_name="Someone else")
        assert rental_of(other.json()["token"]).customer != mine
        mine.refresh_from_db()
        assert mine.full_name == "Kabir Shah"


class TestAShopWithoutOnlinePayment:
    """Most small shops start like that. Customers ask, and someone says yes."""

    @pytest.fixture(autouse=True)
    def no_provider(self, settings, shop):
        settings.PRACTICE_PAYMENTS = False
        shop.upi_id = "lensstudio@okaxis"
        shop.legal_name = "Lens & Light"
        shop.orders_email = "orders@example.com"
        shop.save()

    def ask(self, camera, run):
        with run(execute=True):
            return rental_of(rent(camera).json()["token"])

    def test_someone_asks_and_the_shop_says_yes(self, django_capture_on_commit_callbacks):
        rental = self.ask(make_product(), django_capture_on_commit_callbacks)
        assert (rental.status, rental.is_request) == ("HELD", True)
        assert [one.to for one in mail.outbox] == [["kabir@example.com"], ["orders@example.com"]]
        assert "Kabir Shah wants to rent: 1 x Sony FX3" in mail.outbox[1].body
        front = api(None).get("/api/v1/shops/home/").json()
        assert front["pays_online"] is False

        with django_capture_on_commit_callbacks(execute=True):
            assert manage(rental, "accept").json()["status"] == "CONFIRMED"
        assert mail.outbox[-1].subject == f"Your rental is booked ({rental.reference})"
        assert manage(rental, "accept").json()["code"] == "wrong_status"

    def test_the_items_are_kept_for_a_day(self, django_capture_on_commit_callbacks):
        camera = make_product(items=1)
        rental = self.ask(camera, django_capture_on_commit_callbacks)
        assert timedelta(hours=23) < rental.held_until - timezone.now() < timedelta(hours=25)
        assert rent(camera).json()["code"] == "not_enough_left"

        Rental.objects.update(held_until=timezone.now() - timedelta(minutes=1))
        with django_capture_on_commit_callbacks(execute=True):
            release_unpaid()
        assert mail.outbox[-1].subject.startswith("Sorry, nobody answered")
        assert rent(camera).status_code == 201

    def test_they_can_pay_with_any_upi_app(self, django_capture_on_commit_callbacks):
        rental = self.ask(make_product(), django_capture_on_commit_callbacks)
        page = link(rental.link_token)
        assert api(None).get(page).json()["upi_link"] is None  # Nobody has said yes.
        manage(rental, "accept")
        assert api(None).get(page).json()["upi_link"] == (
            "upi://pay?pa=lensstudio%40okaxis&pn=Lens%20%26%20Light&am=7360.00&cu=INR"
            f"&tn=Rental%20{rental.reference}"
        )
        manage(rental, "payments", cash(7360_00, "upi"))
        assert api(None).get(page).json()["upi_link"] is None

    @pytest.mark.parametrize("wrong", ["lensstudio", "@okaxis", "a b@okaxis", "x@1"])
    def test_a_upi_id_has_a_bank(self, wrong):
        answer = api(make_owner()).patch("/api/v1/shop/", {"upi_id": wrong})
        assert answer.json()["errors"]["upi_id"] == ["A UPI ID looks like name@bank."]


def test_who_still_owes_something():
    camera = make_product(items=4)
    paid = made(camera, payment=cash(7360_00))
    partly = made(camera, payment=cash(7359_99))
    gone = made(camera, first=5, last=6)
    manage(gone, "cancel")
    over = made(camera, first=0, last=0, deposit=0)
    manage(over, "hand-over", {"asset_tags": tags_of(over), "pays_later": True})
    bring_back(over)
    manage(over, "close", {"damage_fee": 50_00})

    found = api(make_manager()).get("/api/v1/rentals/", {"owes": "true"}).json()["results"]
    assert {row["reference"]: row["owed"] for row in found} == {
        partly.reference: 1,
        over.reference: 1180_00 + 50_00,
    }
    assert paid.owed == 0


class TestWhenThingsChangeInBetween:
    def test_an_item_stays_a_product_while_a_customer_has_it(self):
        camera = make_product()
        rental = made(camera, payment=cash(7360_00))
        hand_over(rental)
        path = f"/api/v1/products/{camera.pk}/items/"
        answer = api(make_manager()).put(path, {"asset_tags": []})
        assert answer.json()["code"] == "kept_for_someone_else"

    def test_a_reminder_comes_again_after_a_longer_rental(self, monkeypatch):
        rental = made(
            make_product(),
            customer=WALKS_IN | {"email": "ravi@example.com"},
            payment=cash(7360_00),
        )
        hand_over(rental)
        manage(rental, "extend", {"last_day": day(3)})
        rental.refresh_from_db()
        evening = rental.ends_at - timedelta(days=1)
        monkeypatch.setattr("django.utils.timezone.now", lambda: evening)
        remind_customers()
        remind_customers()
        assert [one.subject for one in mail.outbox] == [
            f"Your rental ends tomorrow ({rental.reference})"
        ]
