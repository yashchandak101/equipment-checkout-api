"""Many requests at the same instant, each on its own database connection.

These only mean something on a real PostgreSQL. They commit for real, so each
test starts with empty tables instead of rolling back.
"""

import random
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import pytest
from django.db import IntegrityError, connections

from common.errors import DomainError
from companies.tenancy import for_all_companies
from core import services
from core.models import Asset, CheckOut, Reservation
from money.models import Entry, Payment, Refund
from rentals import services as rentals
from rentals.models import Rental, shop_of

from .factories import (
    ITEMS_PER_PERSON,
    api,
    home,
    in_days,
    make_asset,
    make_checkout,
    make_employee,
    make_member,
)
from .test_rentals import (
    hold,
    link,
    make_product,
    paid_rental,
    rent,
    rental_of,
    tags_of,
)

pytestmark = pytest.mark.django_db(transaction=True)


def all_at_once(calls):
    """Runs every call in its own thread, released together. Returns the results in order."""
    start = threading.Barrier(len(calls))

    def run(call):
        try:
            start.wait(timeout=10)
            with for_all_companies():
                return call()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def post(member, path, data):
    return lambda: api(member).post(f"/api/v1/{path}", data)


def outcomes(responses):
    return Counter(r.json().get("code", r.status_code) for r in responses)


def test_twenty_people_want_the_same_asset():
    asset = make_asset()
    data = {"asset_tag": asset.asset_tag, "due_at": in_days(2).isoformat()}

    responses = all_at_once([post(make_member(), "checkouts/", data) for _ in range(20)])

    assert outcomes(responses) == {201: 1, "asset_unavailable": 19}
    assert CheckOut.objects.filter(asset=asset, returned_at=None).count() == 1


def test_one_person_asks_for_ten_assets():
    member = make_member()
    calls = [
        post(
            member,
            "checkouts/",
            {"asset_tag": make_asset().asset_tag, "due_at": in_days(2).isoformat()},
        )
        for _ in range(10)
    ]

    responses = all_at_once(calls)

    assert outcomes(responses) == {201: 3, "checkout_limit_reached": 7}


def test_ten_people_book_overlapping_periods():
    asset = make_asset()
    calls = [
        post(
            make_member(),
            "reservations/",
            {
                "asset_tag": asset.asset_tag,
                "starts_at": in_days(2 + n / 10).isoformat(),
                "ends_at": in_days(5).isoformat(),
            },
        )
        for n in range(10)
    ]

    assert outcomes(all_at_once(calls)) == {201: 1, "reservation_clash": 9}


def test_the_same_check_out_is_returned_ten_times():
    member = make_member()
    checkout = make_checkout(make_asset(), member)

    responses = all_at_once([post(member, f"checkouts/{checkout.pk}/return/", {})] * 10)

    assert outcomes(responses) == {200: 1, "already_returned": 9}


def test_checking_out_against_booking_the_same_period():
    # The two rules live in different tables, so only the lock on the asset
    # keeps them apart. Repeat it, because either request may win.
    for _ in range(10):
        asset = make_asset()
        until = in_days(4).isoformat()
        responses = all_at_once(
            [
                post(make_member(), "checkouts/", {"asset_tag": asset.asset_tag, "due_at": until}),
                post(
                    make_member(),
                    "reservations/",
                    {
                        "asset_tag": asset.asset_tag,
                        "starts_at": in_days(1).isoformat(),
                        "ends_at": until,
                    },
                ),
            ]
        )
        assert sorted(r.status_code for r in responses) == [201, 409]


def test_the_database_refuses_what_the_code_should_never_try():
    asset = make_asset()
    make_checkout(asset, make_employee())
    with pytest.raises(IntegrityError, match="one_open_checkout_per_asset"):
        make_checkout(asset, make_employee())

    booking = {"company": home(), "asset": asset, "starts_at": in_days(1), "ends_at": in_days(3)}
    Reservation.objects.create(employee=make_employee(), **booking)
    with pytest.raises(IntegrityError, match="no_overlapping_reservations"):
        Reservation.objects.create(employee=make_employee(), **booking)


def test_a_storm_of_random_actions_leaves_consistent_data():
    assets = [make_asset() for _ in range(4)]
    employees = [make_employee() for _ in range(3)]
    company_id = home().pk

    def busy_person(seed):
        rng = random.Random(seed)  # noqa: S311
        for _ in range(40):
            asset, employee = rng.choice(assets), rng.choice(employees)
            who = {"asset_tag": asset.asset_tag, "employee_code": employee.employee_code}
            start = in_days(rng.uniform(0.1, 20))
            try:
                match rng.randrange(4):
                    case 0:
                        services.check_out(company_id, **who, due_at=in_days(rng.uniform(1, 20)))
                    case 1:
                        still_out = CheckOut.objects.filter(asset=asset, returned_at=None).first()
                        if still_out:
                            services.return_checkout(still_out.pk)
                    case 2:
                        services.reserve(
                            company_id,
                            **who,
                            starts_at=start,
                            ends_at=start + (start - in_days(0)),
                        )
                    case 3:
                        booking = Reservation.objects.active().filter(asset=asset).first()
                        if booking:
                            services.cancel_reservation(booking.pk)
            except DomainError:
                pass  # Being refused is fine. A deadlock or a broken rule isn't.

    all_at_once([lambda seed=seed: busy_person(seed) for seed in range(8)])

    assert CheckOut.objects.count() > 0
    for asset in assets:
        asset.refresh_from_db()
        still_out = CheckOut.objects.filter(asset=asset, returned_at=None).count()
        assert still_out == (1 if asset.status == Asset.Status.CHECKED_OUT else 0)
    for employee in employees:
        still_out = CheckOut.objects.filter(employee=employee, returned_at=None).count()
        assert still_out <= ITEMS_PER_PERSON


class TestRenting:
    """Customers who press the button in the same second."""

    @pytest.fixture
    def camera(self, settings):
        settings.PRACTICE_PAYMENTS = True
        shop = shop_of(home())
        shop.is_open = True
        shop.save()
        product = make_product(items=3)
        # Sixteen customers behind one address is a lot, but this isn't about that limit.
        settings.REST_FRAMEWORK = settings.REST_FRAMEWORK | {"DEFAULT_THROTTLE_CLASSES": []}
        return product

    def test_three_cameras_go_to_three_customers(self, camera):
        answers = all_at_once(
            [partial(rent, camera, email=f"{number}@example.com") for number in range(16)]
        )
        codes = Counter(a.status_code for a in answers)
        assert codes == {201: 3, 409: 13}
        assert Reservation.objects.active().count() == 3

    def test_two_tabs_with_the_same_key_make_one_rental(self, camera):
        answers = all_at_once([partial(rent, camera, key="the-same-key")] * 8)
        assert {a.status_code for a in answers} == {201}
        assert len({a.json()["token"] for a in answers}) == 1

    def test_a_payment_counts_once_however_many_say_so(self, camera):
        token = hold(camera)
        api(None).post(link(token, "pay/"))
        payment = Payment.objects.get()
        all_at_once([partial(rentals.payment_arrived, payment, "pay_1")] * 12)
        assert Entry.objects.filter(kind="PAID").count() == 1
        assert rental_of(token).status == "CONFIRMED"
        assert not Refund.objects.exists()

    def test_cancelling_and_paying_at_once_never_keeps_the_money(self, camera):
        for number in range(6):
            # Early enough to cost nothing, whichever of the two comes first.
            token = hold(camera, first=5, last=6, email=f"{number}@example.com")
            api(None).post(link(token, "pay/"))
            rental = rental_of(token)
            payment = rental.payments.get()
            all_at_once(
                [
                    partial(rentals.payment_arrived, payment, f"pay_{number}"),
                    partial(rentals.cancel, rental.pk),
                ]
            )
            payment.refresh_from_db()
            assert rental_of(token).status == "CANCELLED"
            assert payment.refunded == payment.amount

    def test_two_people_at_the_counter(self, camera):
        """They hand each other's cameras over, at the same moment."""
        pair = [paid_rental(camera, email=f"{n}@example.com") for n in range(2)]
        [[one], [other]] = [tags_of(rental) for rental in pair]
        actor = make_employee()
        all_at_once(
            [
                partial(rentals.hand_over, pair[0].pk, [other], actor=actor),
                partial(rentals.hand_over, pair[1].pk, [one], actor=actor),
            ]
        )
        assert Rental.objects.filter(status="OUT").count() == 2
        assert CheckOut.objects.filter(returned_at=None).count() == 2

    def test_an_employee_and_a_customer_want_the_last_one(self, camera):
        hold(camera, quantity=2)
        [left] = camera.items.exclude(
            pk__in=Reservation.objects.active().values_list("asset", flat=True)
        )
        member = make_member()
        booking = {
            "asset_tag": left.asset_tag,
            "starts_at": in_days(1).isoformat(),
            "ends_at": in_days(2).isoformat(),
        }
        answers = all_at_once(
            [
                partial(rent, camera, email="b@example.com"),
                lambda: api(member).post("/api/v1/reservations/", booking),
            ]
        )
        assert sorted(a.status_code for a in answers) == [201, 409]
